using System;
using System.Collections.Generic;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Navigation;
using System.Windows.Shapes;
using TravelCoreClient.Models;
using TravelCoreClient.Services;


namespace TravelCoreClient
{
    /// <summary>
    /// Interaction logic for BookingsPage.xaml
    /// </summary>
    public partial class BookingsPage : Page
    {
        public BookingsPage()
        {
            InitializeComponent();
        }

        private void Add_Click(object sender, RoutedEventArgs e)
        {
            NavigationService?.Navigate(new AddBookingPage());
        }

        private void Edit_Click(object sender, RoutedEventArgs e)
        {

        }

        private void Delete_Click(object sender, RoutedEventArgs e)
        {

        }

        private async void Refresh_Click(object sender, RoutedEventArgs e)
        {
            try
            {
                RefreshButton.IsEnabled = false;
                List<BookingDto> bookings = await BookingWizardService.GetAllBookings();
                BookingsGrid.ItemsSource = bookings;
            } catch (Exception ex)
            {
                if (!ApiErrors.IsUnauthorized(ex))
                {
                    ErrorText.Text = ApiErrors.Describe(ex);
                    ErrorBanner.Visibility = Visibility.Visible;
                }
            }
            finally
            {
                RefreshButton.IsEnabled = true;
            }
        }

        private void BookingsGrid_SelectionChanged(object sender, SelectionChangedEventArgs e)
        {

        }

        private void BookingsGrid_DoubleClick(object sender, MouseButtonEventArgs e)
        {

        }

        private void SearchBox_TextChanged(object sender, TextChangedEventArgs e)
        {

        }

        private async void Page_Loaded(object sender, RoutedEventArgs e)
        {
            await LoadBookingsAsync();
        }

        private async Task LoadBookingsAsync()
        {
            var bookings = await BookingWizardService.GetAllBookings();
            BookingsGrid.ItemsSource = bookings;
        }
    }
}
